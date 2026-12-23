#include "leanc.h"
#include "w.h"
#include <assert.h>
int main(void){ struct iphdr h; unsigned char *p=(unsigned char*)&h; for(unsigned i=0;i<sizeof h;i++) p[i]=nondet_uchar(); size_t n=nondet_size_t(); enum verdict v=classify(&h,n); LEANC_REACH("v"); assert(v<=V_FRAGMENT); if(v!=V_DROP) assert(n>=20&&h.version==4); return 0; }
