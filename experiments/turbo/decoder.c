// Benchmark ABI for the two generated baseline JPEG geometries only.
// Native and WebAssembly builds share the entire decoder and area filter.
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <setjmp.h>
#include <jpeglib.h>
#ifndef LIBJPEG_TURBO_VERSION_NUMBER
#error libjpeg-turbo required
#endif

struct errors { struct jpeg_error_mgr base; jmp_buf jump; };
static void fail(j_common_ptr c) { longjmp(((struct errors *)c->err)->jump,1); }
static void strict(j_common_ptr c,int level) { if(level<0) fail(c); }
static unsigned min_u(unsigned a,unsigned b) {return a<b?a:b;}
static unsigned max_u(unsigned a,unsigned b) {return a>b?a:b;}

// Accumulate exact area weights in integer coordinates. A source row may
// contribute to two destination rows. No full source pixel buffer is kept.
static int scan(j_decompress_ptr c,uint8_t *dst,unsigned w,unsigned h) {
    unsigned sw=c->output_width,sh=c->output_height,dy=0;
    if(sw<w || sh<h || sw>3840 || sh>2160 || c->output_components!=3) return 0;
    JSAMPLE line[3840*3];
    JSAMPROW row=line;
    uint32_t sums[1024*3]={0};
    // Max 255*3840*2160 + half a denominator fits uint32_t.
    const unsigned divisor=sw*sh;
    for(unsigned y=0;y<sh;y++) {
        if(jpeg_read_scanlines(c,&row,1)!=1) return 0;
        unsigned top=y*h,bottom=top+h;
        while(top<bottom) {
            const unsigned end=min_u(bottom,(dy+1)*sh),wy=end-top;
            if(dy>=h || end<=top) return 0;
            for(unsigned x=0;x<w;x++) {
                const unsigned l=x*sw,r=l+sw;
                for(unsigned sx=l/w;sx*w<r;sx++) {
                    const unsigned weight=wy*(min_u(r,(sx+1)*w)-max_u(l,sx*w));
                    for(unsigned k=0;k<3;k++) sums[3*x+k]+=line[3*sx+k]*weight;
                }
            }
            top=end;
            if(end==(dy+1)*sh) {
                for(unsigned x=0;x<w;x++) {
                    for(unsigned k=0;k<3;k++) {
                        *dst++=(uint8_t)((sums[3*x+k]+divisor/2)/divisor);
                        sums[3*x+k]=0;
                    }
                    *dst++=255;
                }
                dy++;
            }
        }
    }
    return dy==h;
}

int mp_decode(const uint8_t *src,unsigned size,uint8_t *dst,unsigned w,unsigned h,unsigned denominator) {
    if(!src || !dst || !size || size>2097152 || (denominator!=1 && denominator!=2) ||
       !((w==256 && h==144)||(w==1024 && h==576))) return 0;
    struct jpeg_decompress_struct *c=calloc(1,sizeof(*c));
    if(!c) return 0;
    struct errors e;
    c->err=jpeg_std_error(&e.base);
    e.base.error_exit=fail;
    e.base.emit_message=strict;
    if(setjmp(e.jump)) {jpeg_destroy_decompress(c);free(c);return 0;}
    jpeg_create_decompress(c);
    jpeg_mem_src(c,src,size);
    int ok=jpeg_read_header(c,TRUE)==JPEG_HEADER_OK && !c->progressive_mode &&
        !c->arith_code && c->num_components==3 && c->comps_in_scan==3 &&
        c->image_width==(w==256?640u:3840u) && c->image_height==(w==256?360u:2160u);
    c->out_color_space=JCS_RGB;
    c->scale_num=1;c->scale_denom=denominator;
    ok=ok && jpeg_start_decompress(c) && c->output_width*denominator==c->image_width &&
        c->output_height*denominator==c->image_height && scan(c,dst,w,h) && jpeg_finish_decompress(c);
    jpeg_destroy_decompress(c);free(c);
    return ok;
}
