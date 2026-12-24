#include <err.h>
#include <errno.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <unistd.h>
#include <libusb.h>

#define VID_ROCKCHIP       0x2207
#define USB_BULK_CB_SIG    0x43425355U
#define USB_BULK_CS_SIG    0x53425355U
#define K_FW_TEST_UNIT_RDY 0x00
#define K_FW_LBA_READ_10   0x14
#define K_FW_LBA_WRITE_10  0x15
#define K_FW_RESET         0xff

#pragma pack(push, 1)
struct rk_cbw {
    uint32_t signature;
    uint32_t tag;
    uint32_t data_transfer_length;
    uint8_t  flags;
    uint8_t  lun;
    uint8_t  length;
    uint8_t  cdb[16];
};

struct rk_csw {
    uint32_t signature;
    uint32_t tag;
    uint32_t residue;
    uint8_t  status;
};
#pragma pack(pop)

static uint32_t g_tag = 1;

static double now_sec(void) {
    struct timeval tv;
    gettimeofday(&tv, NULL);
    return (double)tv.tv_sec + (double)tv.tv_usec * 1e-6;
}

static void put_be32(uint8_t *p, uint32_t v) {
    p[0] = (uint8_t)(v >> 24);
    p[1] = (uint8_t)(v >> 16);
    p[2] = (uint8_t)(v >> 8);
    p[3] = (uint8_t)(v);
}

static void put_be16(uint8_t *p, uint16_t v) {
    p[0] = (uint8_t)(v >> 8);
    p[1] = (uint8_t)(v);
}

static int bulk_xfer_all(libusb_device_handle *h, uint8_t ep, uint8_t *buf, int len, unsigned int timeout_ms) {
    int done = 0;
    while (done < len) {
        int actual = 0;
        int r = libusb_bulk_transfer(h, ep, buf + done, len - done, &actual, timeout_ms);
        if (r != 0) {
            fprintf(stderr, "libusb_bulk_transfer(ep=0x%02x, rem=%d) failed: %s (%d)\n",
                    ep, len - done, libusb_error_name(r), r);
            return r;
        }
        if (actual == 0)
            break;
        done += actual;
    }
    return (done == len) ? 0 : -EIO;
}

static int rk_cmd_csw(libusb_device_handle *h, uint8_t ep_out, uint8_t ep_in,
                      const struct rk_cbw *cbw, uint8_t *data, int data_len, int is_in) {
    struct rk_csw csw;
    int actual = 0;
    int r = libusb_bulk_transfer(h, ep_out, (uint8_t *)cbw, sizeof(*cbw), &actual, 10000);
    if (r != 0 || actual != (int)sizeof(*cbw)) {
        fprintf(stderr, "CBW send failed: r=%d (%s) actual=%d\n", r, libusb_error_name(r), actual);
        return -EIO;
    }
    if (data_len > 0) {
        r = bulk_xfer_all(h, is_in ? ep_in : ep_out, data, data_len, 30000);
        if (r != 0)
            return r;
    }
    memset(&csw, 0, sizeof(csw));
    r = libusb_bulk_transfer(h, ep_in, (uint8_t *)&csw, sizeof(csw), &actual, 30000);
    if (r != 0 || actual != (int)sizeof(csw)) {
        fprintf(stderr, "CSW recv failed: r=%d (%s) actual=%d\n", r, libusb_error_name(r), actual);
        return -EIO;
    }
    if (csw.signature != USB_BULK_CS_SIG || csw.tag != cbw->tag || csw.status != 0) {
        fprintf(stderr, "CSW error: sig=0x%08x tag=%u/%u status=%u\n",
                csw.signature, csw.tag, cbw->tag, csw.status);
        return -EIO;
    }
    return 0;
}

static int rk_test_unit_ready(libusb_device_handle *h, uint8_t ep_out, uint8_t ep_in) {
    struct rk_cbw cbw;
    memset(&cbw, 0, sizeof(cbw));
    cbw.signature = USB_BULK_CB_SIG;
    cbw.tag = g_tag++;
    cbw.flags = 0x80;
    cbw.length = 6;
    cbw.cdb[0] = K_FW_TEST_UNIT_RDY;
    return rk_cmd_csw(h, ep_out, ep_in, &cbw, NULL, 0, 1);
}

static int rk_rw_lba(libusb_device_handle *h, uint8_t ep_out, uint8_t ep_in,
                     uint32_t lba, uint16_t nsec, uint8_t *buf, int is_read) {
    struct rk_cbw cbw;
    uint32_t bytes = (uint32_t)nsec * 512U;
    memset(&cbw, 0, sizeof(cbw));
    cbw.signature = USB_BULK_CB_SIG;
    cbw.tag = g_tag++;
    cbw.data_transfer_length = bytes;
    cbw.flags = is_read ? 0x80 : 0x00;
    cbw.length = 10;
    cbw.cdb[0] = is_read ? K_FW_LBA_READ_10 : K_FW_LBA_WRITE_10;
    put_be32(&cbw.cdb[2], lba);
    put_be16(&cbw.cdb[7], nsec);
    return rk_cmd_csw(h, ep_out, ep_in, &cbw, buf, (int)bytes, is_read);
}

static int rk_reset(libusb_device_handle *h, uint8_t ep_out, uint8_t ep_in, uint8_t subcode) {
    struct rk_cbw cbw;
    memset(&cbw, 0, sizeof(cbw));
    cbw.signature = USB_BULK_CB_SIG;
    cbw.tag = g_tag++;
    cbw.flags = 0x00;
    cbw.length = 6;
    cbw.cdb[0] = K_FW_RESET;
    cbw.cdb[1] = subcode;
    return rk_cmd_csw(h, ep_out, ep_in, &cbw, NULL, 0, 0);
}

static libusb_device_handle *open_rockusb(uint8_t *ep_out, uint8_t *ep_in, int wait_sec) {
    for (int attempt = 0; attempt <= wait_sec * 4; attempt++) {
        libusb_device **list = NULL;
        ssize_t n = libusb_get_device_list(NULL, &list);
        for (ssize_t i = 0; i < n; i++) {
            struct libusb_device_descriptor dd;
            if (libusb_get_device_descriptor(list[i], &dd) != 0)
                continue;
            if (dd.idVendor != VID_ROCKCHIP)
                continue;
            struct libusb_config_descriptor *cfg = NULL;
            if (libusb_get_active_config_descriptor(list[i], &cfg) != 0 || !cfg)
                continue;
            int found_if = -1;
            uint8_t out_addr = 0, in_addr = 0;
            for (int ifi = 0; ifi < cfg->bNumInterfaces; ifi++) {
                const struct libusb_interface *intf = &cfg->interface[ifi];
                for (int alt = 0; alt < intf->num_altsetting; alt++) {
                    const struct libusb_interface_descriptor *id = &intf->altsetting[alt];
                    if (id->bInterfaceClass == 0xff && id->bInterfaceSubClass == 0x06 &&
                        id->bInterfaceProtocol == 0x05 && id->bNumEndpoints >= 2) {
                        for (int e = 0; e < id->bNumEndpoints; e++) {
                            uint8_t addr = id->endpoint[e].bEndpointAddress;
                            if ((id->endpoint[e].bmAttributes & 0x3) == LIBUSB_TRANSFER_TYPE_BULK) {
                                if (addr & LIBUSB_ENDPOINT_IN)
                                    in_addr = addr;
                                else
                                    out_addr = addr;
                            }
                        }
                        if (out_addr && in_addr)
                            found_if = id->bInterfaceNumber;
                    }
                }
            }
            libusb_free_config_descriptor(cfg);
            if (found_if >= 0) {
                libusb_device_handle *h = NULL;
                if (libusb_open(list[i], &h) == 0) {
                    libusb_set_auto_detach_kernel_driver(h, 1);
                    if (libusb_claim_interface(h, found_if) == 0) {
                        *ep_out = out_addr;
                        *ep_in = in_addr;
                        fprintf(stderr, "[rkflash] Connected to 0x%04x:0x%04x (if=%d, ep_out=0x%02x, ep_in=0x%02x)\n",
                                dd.idVendor, dd.idProduct, found_if, out_addr, in_addr);
                        libusb_free_device_list(list, 1);
                        return h;
                    }
                    libusb_close(h);
                }
            }
        }
        if (list)
            libusb_free_device_list(list, 1);
        usleep(250000);
    }
    return NULL;
}

static size_t fread_full(uint8_t *buf, size_t want, FILE *fp) {
    size_t got = 0;
    while (got < want) {
        size_t n = fread(buf + got, 1, want - got, fp);
        if (n == 0)
            break;
        got += n;
    }
    return got;
}

struct chk_spot {
    const char *name;
    uint32_t lba;
    uint8_t  saved[32768]; /* 64 sectors */
    int      captured;
};

int main(int argc, char **argv) {
    if (argc < 2) {
        fprintf(stderr,
                "Usage:\n"
                "  %s info\n"
                "  %s flash <expected_bytes>       (reads raw image from stdin)\n"
                "  %s read <lba> <nsec>            (writes raw bytes to stdout)\n"
                "  %s writefile <lba> <path>       (64KiB-aligned write for scratch staging)\n"
                "  %s patch                        (reads [lba][nsec][data] stream from stdin)\n"
                "  %s console                      (detach Rockusb into USB ACM console)\n"
                "  %s reboot                       (reboot board)\n",
                argv[0], argv[0], argv[0], argv[0], argv[0], argv[0], argv[0]);
        return 1;
    }
    if (libusb_init(NULL) != 0)
        errx(1, "libusb_init failed");

    uint8_t ep_out = 0, ep_in = 0;
    libusb_device_handle *h = open_rockusb(&ep_out, &ep_in, 20);
    if (!h) {
        libusb_exit(NULL);
        errx(1, "Timed out waiting for Rockusb device (0x2207, bulk endpoints)");
    }

    int rc = 0;
    if (strcmp(argv[1], "info") == 0) {
        uint8_t sec[4096];
        if (rk_test_unit_ready(h, ep_out, ep_in) != 0)
            errx(1, "TEST_UNIT_READY failed");
        if (rk_rw_lba(h, ep_out, ep_in, 0, 8, sec, 1) != 0)
            errx(1, "Read LBA 0..7 failed");
        printf("Rockusb READY! LBA 0 first 16 bytes:");
        for (int i = 0; i < 16; i++)
            printf(" %02x", sec[i]);
        printf("\n");
    } else if (strcmp(argv[1], "read") == 0) {
        if (argc < 4)
            errx(1, "read requires <lba> <nsec>");
        uint32_t lba = (uint32_t)strtoul(argv[2], NULL, 0);
        uint16_t nsec = (uint16_t)strtoul(argv[3], NULL, 0);
        uint8_t *rbuf = malloc((size_t)nsec * 512U);
        if (!rbuf)
            errx(1, "malloc");
        if (rk_rw_lba(h, ep_out, ep_in, lba, nsec, rbuf, 1) != 0)
            errx(1, "Read failed");
        fwrite(rbuf, 1, (size_t)nsec * 512U, stdout);
        free(rbuf);
    } else if (strcmp(argv[1], "patch") == 0) {
        /* Read stream of [uint32_t lba][uint32_t nsec][nsec*512 bytes] records from stdin */
        uint32_t hdr[2];
        uint64_t total_patched = 0;
        uint32_t chunks = 0;
        while (fread_full((uint8_t *)hdr, sizeof(hdr), stdin) == sizeof(hdr)) {
            uint32_t lba = hdr[0];
            uint32_t rem_sec = hdr[1];
            while (rem_sec > 0) {
                uint16_t nsec;
                if (rem_sec >= 256)
                    nsec = 256;
                else if (rem_sec >= 128)
                    nsec = 128;
                else
                    nsec = (uint16_t)rem_sec;
                size_t bytes = (size_t)nsec * 512U;
                uint8_t *pbuf = malloc(bytes);
                if (!pbuf)
                    errx(1, "malloc");
                if (fread_full(pbuf, bytes, stdin) != bytes)
                    errx(1, "Short patch stream");
                if (rk_rw_lba(h, ep_out, ep_in, lba, nsec, pbuf, 0) != 0)
                    errx(1, "Patch write failed at LBA %u", lba);
                free(pbuf);
                lba += nsec;
                rem_sec -= nsec;
                total_patched += bytes;
                chunks++;
            }
        }
        printf("PATCH_SUCCESS: %u chunks, %llu bytes (%.2f MiB)\n",
               chunks, (unsigned long long)total_patched,
               (double)total_patched / (1024.0 * 1024.0));
    } else if (strcmp(argv[1], "writefile") == 0) {
        if (argc < 4)
            errx(1, "writefile requires <lba> <path>");
        uint32_t lba = (uint32_t)strtoul(argv[2], NULL, 0);
        FILE *fp = fopen(argv[3], "rb");
        if (!fp)
            err(1, "fopen %s", argv[3]);
        const uint16_t chunk_sec = 256;
        uint8_t *wbuf = malloc((size_t)chunk_sec * 512U);
        if (!wbuf)
            errx(1, "malloc");
        uint64_t total_padded = 0;
        uint64_t file_bytes = 0;
        for (;;) {
            memset(wbuf, 0xff, (size_t)chunk_sec * 512U);
            size_t got = fread_full(wbuf, (size_t)chunk_sec * 512U, fp);
            if (got == 0)
                break;
            file_bytes += got;
            /* Pad tail up to 128-sector (64 KiB = EP_BUFFER_SIZE) boundary to avoid DWC3 ping-pong partial-tail bug */
            uint16_t raw_sec = (uint16_t)((got + 511U) / 512U);
            uint16_t nsec = (raw_sec <= 128) ? 128 : 256;
            if (rk_rw_lba(h, ep_out, ep_in, lba, nsec, wbuf, 0) != 0)
                errx(1, "writefile failed at LBA %u", lba);
            lba += nsec;
            total_padded += (uint64_t)nsec * 512ULL;
        }
        fclose(fp);
        free(wbuf);
        printf("WRITEFILE_OK: file_bytes=%llu (0x%llx), padded_bytes=%llu (%llu sectors)\n",
               (unsigned long long)file_bytes, (unsigned long long)file_bytes,
               (unsigned long long)total_padded, (unsigned long long)(total_padded / 512ULL));
    } else if (strcmp(argv[1], "console") == 0) {
        printf("Detaching Rockusb into USB ACM console (subcode 0x55)...\n");
        rc = rk_reset(h, ep_out, ep_in, 0x55);
        printf("Detach status: %d\n", rc);
    } else if (strcmp(argv[1], "reboot") == 0) {
        printf("Sending Rockusb K_FW_RESET (normal boot)...\n");
        rc = rk_reset(h, ep_out, ep_in, 0x00);
        printf("Reboot command status: %d\n", rc);
    } else if (strcmp(argv[1], "flash") == 0) {
        if (argc < 3)
            errx(1, "flash requires <expected_bytes>");
        uint64_t expected_bytes = strtoull(argv[2], NULL, 0);
        uint32_t total_sectors = (uint32_t)(expected_bytes / 512ULL);
        const uint16_t chunk_sec = 256; /* 128 KiB per CBW */
        const size_t chunk_bytes = (size_t)chunk_sec * 512U;
        uint8_t *buf = malloc(chunk_bytes);
        uint8_t *vbuf = malloc(32768);
        if (!buf || !vbuf)
            errx(1, "malloc failed");

        struct chk_spot spots[5] = {
            {"Primary GPT (LBA 0..63)", 0, {0}, 0},
            {"IDB Loader (LBA 64..127)", 64, {0}, 0},
            {"rootfs Superblock (LBA 32768..32831)", 32768, {0}, 0},
            {"Mid-image 1GiB (LBA 2097152..2097215)", 2097152, {0}, 0},
            {"Backup GPT (End - 64)", total_sectors >= 64 ? total_sectors - 64 : 0, {0}, 0},
        };

        if (rk_test_unit_ready(h, ep_out, ep_in) != 0)
            errx(1, "TEST_UNIT_READY failed before flash");

        double t0 = now_sec();
        double last_log = t0;
        uint64_t written_bytes = 0;
        uint32_t cur_lba = 0;

        fprintf(stderr, "[rkflash] Streaming %.1f MiB (%u sectors) to LBA 0..%u...\n",
                (double)expected_bytes / (1024.0 * 1024.0), total_sectors, total_sectors - 1);

        for (;;) {
            size_t got = fread_full(buf, chunk_bytes, stdin);
            if (got == 0)
                break;
            if (got % 512 != 0)
                errx(1, "Input stream not 512-byte sector aligned (got=%zu)", got);
            uint16_t nsec = (uint16_t)(got / 512U);

            for (int s = 0; s < 5; s++) {
                if (spots[s].lba >= cur_lba && spots[s].lba + 64 <= cur_lba + nsec) {
                    size_t off = (size_t)(spots[s].lba - cur_lba) * 512U;
                    memcpy(spots[s].saved, buf + off, 32768);
                    spots[s].captured = 1;
                }
            }

            uint16_t off_sec = 0;
            uint16_t rem_sec = nsec;
            while (rem_sec > 0) {
                uint16_t step_sec = (rem_sec < 256 && rem_sec > 128) ? 128 : rem_sec;
                if (rk_rw_lba(h, ep_out, ep_in, cur_lba + off_sec, step_sec, buf + ((size_t)off_sec * 512U), 0) != 0)
                    errx(1, "Write failed at LBA %u (nsec=%u)", cur_lba + off_sec, step_sec);
                off_sec += step_sec;
                rem_sec -= step_sec;
            }

            cur_lba += nsec;
            written_bytes += got;

            double now = now_sec();
            if ((now - last_log) >= 5.0 || written_bytes == expected_bytes) {
                double dt = now - t0;
                double mbps = dt > 0 ? ((double)written_bytes / (1024.0 * 1024.0)) / dt : 0.0;
                double pct = expected_bytes ? (100.0 * (double)written_bytes / (double)expected_bytes) : 0.0;
                double rem = (mbps > 0 && expected_bytes > written_bytes)
                             ? (((double)(expected_bytes - written_bytes) / (1024.0 * 1024.0)) / mbps)
                             : 0.0;
                fprintf(stderr, "  [%5.1f%%] %6.1f / %6.1f MiB | %5.2f MiB/s | ETA %4.0fs\n",
                        pct,
                        (double)written_bytes / (1024.0 * 1024.0),
                        (double)expected_bytes / (1024.0 * 1024.0),
                        mbps, rem);
                last_log = now;
            }
        }

        if (written_bytes != expected_bytes)
            errx(1, "Byte count mismatch! wrote %llu, expected %llu",
                 (unsigned long long)written_bytes, (unsigned long long)expected_bytes);

        fprintf(stderr, "[rkflash] Write finished in %.1fs! Verifying 5 critical checkpoints from NVMe...\n",
                now_sec() - t0);

        for (int s = 0; s < 5; s++) {
            if (!spots[s].captured) {
                fprintf(stderr, "  [WARN] Spot %s not captured\n", spots[s].name);
                continue;
            }
            memset(vbuf, 0, 32768);
            if (rk_rw_lba(h, ep_out, ep_in, spots[s].lba, 64, vbuf, 1) != 0)
                errx(1, "Verify read failed at %s (LBA %u)", spots[s].name, spots[s].lba);
            if (memcmp(vbuf, spots[s].saved, 32768) != 0)
                errx(1, "DATA MISMATCH at %s (LBA %u)!", spots[s].name, spots[s].lba);
            fprintf(stderr, "  [VERIFY OK] %-40s (LBA %u..%u)\n",
                    spots[s].name, spots[s].lba, spots[s].lba + 63);
        }
        printf("FLASH_AND_VERIFY_SUCCESS (%llu bytes)\n", (unsigned long long)written_bytes);
        free(vbuf);
        free(buf);
    } else {
        errx(1, "Unknown command: %s", argv[1]);
    }

    libusb_close(h);
    libusb_exit(NULL);
    return rc;
}
