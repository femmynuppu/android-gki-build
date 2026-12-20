#!/usr/bin/env bash
# Smoke-test the exact generated 4 KiB codec backends on the build host.
# This shim provides allocation and type aliases only, no mock compression.
set -euo pipefail
kernel=$(cd "${1:?usage: test-zram.sh /path/to/common}" && pwd)
z="$kernel/drivers/block/zram"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/include/linux"
cd "$tmp"
for f in module string types stddef kernel vmalloc mm local_lock; do
  echo '#include "compat.h"' > "include/linux/$f.h"
done
cat > include/compat.h <<'C'
#pragma once
#include <limits.h>
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include <sys/types.h>
#define PAGE_SIZE 4096U
#define EXPORT_SYMBOL(sym)
#define MODULE_DESCRIPTION(sym)
#define MODULE_LICENSE(sym)
#define likely(x) __builtin_expect(!!(x),1)
#define unlikely(x) __builtin_expect(!!(x),0)
#define uint_fast32_t kernel_uint_fast32_t
#define int_fast32_t kernel_int_fast32_t
#define __percpu
typedef int local_lock_t;
typedef int32_t s32;
struct hlist_node { int placeholder; };
/* Match the existing Linux mm_types.h declaration to catch collisions. */
struct page;
struct encoded_page;
struct encoded_page *encode_page(struct page *, unsigned long);
static inline void *vzalloc(size_t n) {return calloc(n,1);}
static inline void vfree(void *p) {free(p);}
C
cat > page.c <<'C'
#include "compat.h"
#include "zcomp.h"
extern const struct zcomp_ops backend_lz4k, backend_lz4kd, backend_lz4k_oplus;
static uint32_t seed=987654321;
static uint32_t random32(void) {
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    return seed;
}
static int run(const struct zcomp_ops *ops)
{
    struct zcomp_ctx ctx = {0};
    struct zcomp_params p = {.level=ZCOMP_PARAM_NO_LEVEL};
    if (ops->setup_params(&p) || ops->create_ctx(&p,&ctx)) return 1;
    unsigned char src[PAGE_SIZE], dst[2*PAGE_SIZE], ret[PAGE_SIZE];
    unsigned roundtrips=0, raw=0;
    for (int n=0; n < 8192; ++n) {
        unsigned kind=n%8;
        for (int i=0; i < PAGE_SIZE; ++i) {
            switch(kind) {
            case 0: src[i] = 0; break;
            case 1: src[i] = i%251; break;
            case 2: src[i] = random32(); break;
            case 3: src[i] = (i%192 < 96) ? random32() : 0; break;
            case 4: src[i] = random32() % 3; break;
            case 5: src[i] = (i < 512) ? random32() : src[i-511]; break;
            case 6: src[i] = (i < (n % PAGE_SIZE)) ? random32() : 0; break;
            default: src[i] = ((i & 127) > 64) ? 0x7f : (n+i) & 0xff; break;
            }
        }
        memset(dst, 0xca, sizeof(dst));
        memset(ret, 0x35, sizeof(ret));
        struct zcomp_req r={.src=src,.src_len=PAGE_SIZE,.dst=dst,.dst_len=sizeof(dst)};
        int err=ops->compress(&p,&ctx,&r);
        if(err || r.dst_len > sizeof(dst) || r.dst_len==0) {
            fprintf(stderr,"FAIL %s case %d err %d len %zu\n",ops->name,n,err,r.dst_len);
            return 2;
        }
        if (r.dst_len >= PAGE_SIZE) {raw++;continue;}
        unsigned char *compressed = malloc(r.dst_len);
        if (!compressed) return 4;
        memcpy(compressed, dst, r.dst_len);
        struct zcomp_req q={.src=compressed,.src_len=r.dst_len,.dst=ret,.dst_len=sizeof(ret)};
        err=ops->decompress(&p,&ctx,&q);
        free(compressed);
        if (err || memcmp(src,ret,PAGE_SIZE)) {
            fprintf(stderr,"FAIL %s case %d decode %d length %zu\n",ops->name,n,err,r.dst_len);
            return 3;
        }
        roundtrips++;
    }
    ops->destroy_ctx(&ctx);
    ops->release_params(&p);
    printf("PASS %s: %u compressed round trips, %u uncompressed pages\n",ops->name,roundtrips,raw);
    return roundtrips==0 || raw==0;
}
int main(void) {
    int a=run(&backend_lz4k);
    int b=run(&backend_lz4kd);
    int c=run(&backend_lz4k_oplus);
    return a||b||c;
}
C
cp "$kernel/include/linux/lz4k.h" "$kernel/include/linux/lz4kd.h" include/linux/
"${HOSTCC:-cc}" -g -std=gnu11 -D__KERNEL__ -Iinclude -I"$z" -fno-omit-frame-pointer -fsanitize=address -O2 \
    "$z"/lz4k{,d}_{encode,decode}.c "$z"/lz4k_{compress,decompress}.c "$z"/backend_lz4k{,d,_oplus}.c page.c -o page
./page
