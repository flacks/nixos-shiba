#define main fs_flush_program_main
#define ioctl modeled_ioctl
#include "../tools/shiba-ufs-fs-flush.c"
#undef main
#undef ioctl
#include <assert.h>
#include <stdarg.h>
static int fault,calls;
int modeled_ioctl(int fd,unsigned long request,...)
{
 va_list ap;va_start(ap,request);sg_io_hdr_t *h=va_arg(ap,sg_io_hdr_t *);va_end(ap);
 assert(fd==42 && request==SG_IO);calls++;
 assert(h->interface_id=='S' && h->cmd_len==10 && h->cmdp[0]==0x35);
 for(unsigned i=1;i<10;i++)assert(!h->cmdp[i]);
 assert(h->dxfer_direction==SG_DXFER_NONE && !h->dxferp && !h->dxfer_len && !h->flags && !h->iovec_count);
 assert(h->timeout==10000 && h->mx_sb_len==96);
 switch(fault) {
  case 1:h->status=2;break; case 2:h->masked_status=1;break;case 3:h->msg_status=1;break;
  case 4:h->host_status=1;break;case 5:h->driver_status=1;break;case 6:h->info=1;break;
  case 7:h->resid=1;break;case 8:h->resid=-1;break;case 9:h->sb_len_wr=1;h->sbp[0]=0x70;break;
  case 10:errno=EINTR;return -1;case 11:errno=EIO;return -1;case 12:errno=ETIMEDOUT;return -1;
 }
 return 0;
}
int main(void)
{
 for(fault=0;fault<=12;fault++) {
  struct fs_flush_record r;calls=0;
  int ok=fs_flush_command(42,&r);
  assert(ok==!fault && calls==1);
  assert(r.saved_errno==(fault==10?EINTR:fault==11?EIO:fault==12?ETIMEDOUT:0));
  if(fault==9)assert(r.sense[0]==0x70);
 }
 puts("actual FS flush adapter:13 completion/error cases passed; no device");return 0;
}
