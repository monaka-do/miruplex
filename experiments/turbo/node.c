#include <node_api.h>
#include <stdint.h>
int mp_decode(const uint8_t*,unsigned,uint8_t*,unsigned,unsigned,unsigned);

static napi_value decode(napi_env env,napi_callback_info info) {
    size_t n=4,len;
    napi_value a[4],out,buffer;
    uint32_t w,h,d;
    void *src,*dst;
    if(napi_get_cb_info(env,info,&n,a,NULL,NULL)!=napi_ok || n!=4 ||
       napi_get_arraybuffer_info(env,a[0],&src,&len)!=napi_ok || len>2097152 ||
       napi_get_value_uint32(env,a[1],&w)!=napi_ok || napi_get_value_uint32(env,a[2],&h)!=napi_ok ||
       napi_get_value_uint32(env,a[3],&d)!=napi_ok || !w || !h || w>1024 || h>576 ||
       napi_create_arraybuffer(env,4*w*h,&dst,&buffer)!=napi_ok ||
       !mp_decode(src,(unsigned)len,dst,w,h,d) ||
       napi_create_typedarray(env,napi_uint8_clamped_array,4*w*h,buffer,0,&out)!=napi_ok) {
        napi_throw_error(env,NULL,"InvalidImage");return NULL;
    }
    return out;
}
NAPI_MODULE_INIT() {
    (void)exports;
    napi_value fn;
    if(napi_create_function(env,"decode",NAPI_AUTO_LENGTH,decode,NULL,&fn)!=napi_ok) return NULL;
    return fn;
}
