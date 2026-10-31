#define _GNU_SOURCE
#include <stdlib.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <openssl/evp.h>
static unsigned char *original;
static int stopped;
static void *review_memcpy(void *d, const void *s, size_t n)
{
    void *r = memcpy(d, s, n);
    if (s == original && n == 65536) stopped = 1;
    return r;
}
#define memcpy review_memcpy
#include "../tools/shiba-ufs-image-core.h"
#undef memcpy
static unsigned char *media;
static unsigned gates, writes, flushes;
static int stop_requested(void *v) { (void)v; return stopped; }
static int ready(void *v) { (void)v; gates++; return 1; }
static int submit(void *v, const char *phase, const unsigned char *c, unsigned n,
                  int dir, void *b, unsigned bytes)
{
    uint64_t lba=0;
    (void)v; (void)n; (void)dir;
    if (c[0] == 0x35) { flushes++; return 0; }
    for(unsigned i=2;i<10;i++) lba=(lba<<8)|c[i];
    size_t offset=(lba-153478)*4096;
    if (!strcmp(phase,"restore-write")) { writes++; memcpy(media+offset,b,bytes); }
    else memcpy(b,media+offset,bytes);
    return 0;
}
int main(void)
{
    unsigned char old_sha[32], before_sha[32]; unsigned size;
    original=malloc(IMAGE_RESTORE_BYTES); media=malloc(IMAGE_RESTORE_BYTES);
    if(!original||!media) return 3;
    memset(original,0xa5,IMAGE_RESTORE_BYTES);memset(media,0x5a,IMAGE_RESTORE_BYTES);
    EVP_Digest(original,IMAGE_RESTORE_BYTES,old_sha,&size,EVP_sha256(),NULL);
    EVP_Digest(media,IMAGE_RESTORE_BYTES,before_sha,&size,EVP_sha256(),NULL);
    struct image_restore_transport t={.submit=submit,.can_begin=ready,.stop_requested=stop_requested};
    struct image_restore_result r;
    image_restore_transaction(&t,original,old_sha,before_sha,&r);
    printf("{\"stop_set_during_first_payload_copy\":true,\"gates\":%u,\"writes\":%u,\"flushes\":%u,\"interrupted\":%d,\"accepted\":%d}\n",gates,writes,flushes,r.interrupted,r.accepted);
    free(original);free(media);
    return writes ? 2 : 0;
}
