/* Actual SG_IO adapter with only ioctl replaced; no device is opened. */
#define main image_program_main
#define ioctl image_test_ioctl
#include "../tools/shiba-ufs-image-restore.c"
#undef ioctl
#undef main
#include <assert.h>
#include <stdarg.h>

static int calls, fault;
int image_test_ioctl(int fd, unsigned long request, ...)
{
    va_list args;
    sg_io_hdr_t *h;
    va_start(args, request); h = va_arg(args, sg_io_hdr_t *); va_end(args);
    assert(fd == 42 && request == SG_IO);
    calls++;
    assert(h->interface_id == 'S' && h->cmd_len == 16 && h->cmdp[0] == 0x8a);
    assert(h->dxfer_direction == SG_DXFER_TO_DEV && h->dxfer_len == 65536);
    assert(h->timeout == 10000 && h->mx_sb_len == 96 && h->sbp[0] == 0);
    assert(h->flags == 0 && h->iovec_count == 0);
    switch (fault) {
    case 1: h->status = 2; break;
    case 2: h->masked_status = 1; break;
    case 3: h->msg_status = 1; break;
    case 4: h->host_status = 1; break;
    case 5: h->driver_status = 1; break;
    case 6: h->info = 1; break;
    case 7: h->resid = 1; break;
    case 8: h->resid = -1; break;
    case 9: h->sb_len_wr = 1; h->sbp[0] = 0x70; break;
    case 10: errno = EINTR; return -1;
    case 11: errno = EIO; return -1;
    case 12: errno = ETIMEDOUT; return -1;
    }
    return 0;
}
int main(void)
{
    unsigned char cdb[16] = {0x8a}, buffer[65536], digest[32];
    struct image_context context = { .fd = 42 };
    cdb[13] = 16;
    for (fault = 0; fault <= 12; fault++) {
        image_io_count = 0; calls = 0;
        int rc = image_submit(&context, "restore-write", cdb, 16, SG_DXFER_TO_DEV, buffer, sizeof(buffer));
        assert((rc == 0) == !fault && calls == 1 && image_io_count == 1);
        assert(image_io_records[0].rc == (fault >= 10 ? -1 : 0));
        if (fault == 9) assert(image_io_records[0].sense[0] == 0x70);
    }
    calls = 0; image_io_count = IMAGE_IO_RECORDS;
    assert(image_submit(&context, "restore-write", cdb, 16, SG_DXFER_TO_DEV, buffer, sizeof(buffer)) == -1);
    assert(calls == 0);
    image_io_count = 0;
    assert(image_submit(&context, "restore-write", cdb, 17, SG_DXFER_TO_DEV, buffer, sizeof(buffer)) == -1);
    assert(calls == 0);
    const unsigned char line[] = "1a875b0a3f9ea933dc1353c13efc2221fcdde81111f595d158acea6b846de478\n";
    assert(image_parse_sha(line, 65, digest));
    assert(!memcmp(digest, image_original_sha, 32));
    assert(!image_parse_sha(line, 64, digest));
    unsigned char bad[65]; memcpy(bad, line, 65); bad[0] = 'G';
    assert(!image_parse_sha(bad, 65, digest));
    memcpy(bad, line, 65); bad[64] = ' ';
    assert(!image_parse_sha(bad, 65, digest));
    /* A full diagnostic pipe must not block command submission. */
    int pipefd[2], saved = dup(STDOUT_FILENO), flags;
    char fill[4096] = {0};
    assert(saved >= 0 && !pipe(pipefd) && dup2(pipefd[1], STDOUT_FILENO) >= 0);
    flags = fcntl(STDOUT_FILENO, F_GETFL);
    assert(flags >= 0 && !fcntl(STDOUT_FILENO, F_SETFL, flags | O_NONBLOCK));
    while (write(STDOUT_FILENO, fill, sizeof(fill)) > 0) {}
    assert(errno == EAGAIN && !fcntl(STDOUT_FILENO, F_SETFL, flags));
    alarm(2);
    image_io_count = 0; fault = 0; calls = 0;
    assert(!image_submit(&context, "restore-write", cdb, 16, SG_DXFER_TO_DEV, buffer, sizeof(buffer)));
    assert(calls == 1);
    alarm(0);
    assert(dup2(saved, STDOUT_FILENO) >= 0);
    close(saved); close(pipefd[0]); close(pipefd[1]);
    puts("actual SG_IO adapter:13 completion cases, bounds and fixed digest parser passed");
    return 0;
}
