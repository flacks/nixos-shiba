#define _GNU_SOURCE
#define main gpt_production_main
#define ioctl gpt_fake_ioctl
#include "../tools/shiba-ufs-gpt.c"
#undef ioctl
#undef main
#include <assert.h>
#include <stdarg.h>

static unsigned ioctl_calls;
static int fault;
int gpt_fake_ioctl(int fd,unsigned long request,...)
{
	va_list args;
	sg_io_hdr_t *h;
	assert(fd==-99 && request==SG_IO);
	va_start(args,request); h=va_arg(args,sg_io_hdr_t *); va_end(args);
	ioctl_calls++;
	assert(h->interface_id=='S' && h->timeout==10000 && h->cmd_len==16);
	assert(h->dxfer_len==4096 && h->dxfer_direction==SG_DXFER_FROM_DEV);
	assert(h->sbp && h->mx_sb_len==96 && !h->sb_len_wr && !h->resid);
	assert(h->cmdp[0]==0x88);
	switch(fault) {
	case 1: errno=EIO; return -1;
	case 2: h->status=1; break;
	case 3: h->masked_status=1; break;
	case 4: h->msg_status=1; break;
	case 5: h->host_status=1; break;
	case 6: h->driver_status=1; break;
	case 7: h->info=1; break;
	case 8: h->resid=1; break;
	case 9: h->resid=-1; break;
	case 10: h->sb_len_wr=1; break;
	case 11: errno=EIO; break;
	}
	return 0;
}

int main(void)
{
	struct gpt_context c={.fd=-99};
	unsigned char data[4096], cdb[16]={0x88};
	unsigned char originals[GPT_PRIMARY_BYTES+GPT_BACKUP_BYTES];
	char name[]="/dev/shm/shiba-gpt-assets-XXXXXX";
	int directory,asset;
	const unsigned bytes=sizeof(originals);
	for (fault=0;fault<=11;fault++) {
		int rc=gpt_submit_io(&c,"test read",cdb,sizeof(cdb),SG_DXFER_FROM_DEV,data,sizeof(data));
		assert((rc==0)==(fault==0));
	}
	assert(ioctl_calls==12 && c.io_count==12);
	gpt_abort_requested=1;
	assert(gpt_submit_io(&c,"cancelled",cdb,sizeof(cdb),SG_DXFER_FROM_DEV,data,sizeof(data))<0);
	assert(ioctl_calls==12 && c.io_count==12);
	gpt_abort_requested=0;
	c.io_count=22;
	assert(gpt_submit_io(&c,"overflow",cdb,sizeof(cdb),SG_DXFER_FROM_DEV,data,sizeof(data))<0);
	assert(ioctl_calls==12);
	assert(mkdtemp(name));
	directory=open(name,O_RDONLY|O_DIRECTORY|O_CLOEXEC);
	assert(directory>=0);
	asset=openat(directory,"originals.bin",O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC,0600);
	assert(asset>=0);
	memset(originals,0x53,bytes);
	assert(write(asset,originals,bytes)==bytes && !fchmod(asset,0400) && !close(asset));
	memset(originals,0,bytes);
	assert(gpt_read_originals(directory,originals,geteuid()));
	assert(!gpt_read_originals(directory,originals,geteuid()+1));
	for (unsigned i=0;i<bytes;i++) assert(originals[i]==0x53);
	assert(!fchmodat(directory,"originals.bin",0600,0));
	assert(!gpt_read_originals(directory,originals,geteuid()));
	assert(!fchmodat(directory,"originals.bin",0400,0));
	assert(!linkat(directory,"originals.bin",directory,"alias",0));
	assert(!gpt_read_originals(directory,originals,geteuid()));
	assert(!unlinkat(directory,"alias",0) && !unlinkat(directory,"originals.bin",0));
	assert(!symlinkat("/dev/null",directory,"originals.bin"));
	assert(!gpt_read_originals(directory,originals,geteuid()));
	assert(!unlinkat(directory,"originals.bin",0));
	assert(!mkfifoat(directory,"originals.bin",0400));
	assert(!gpt_read_originals(directory,originals,geteuid()));
	assert(!unlinkat(directory,"originals.bin",0));
	asset=openat(directory,"originals.bin",O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC,0400);
	assert(asset>=0 && !close(asset));
	assert(!gpt_read_originals(directory,originals,geteuid()));
	assert(!unlinkat(directory,"originals.bin",0) && !close(directory) && !rmdir(name));
	puts("Actual GPT adapter: all completion fields, bounded diagnostics and private RAM file controls passed.");
	return 0;
}
