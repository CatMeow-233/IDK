#include "leanc.h"
#include "w.h"
#include <assert.h>
int main(void){ char s[6],d[4]; for(int i=0;i<5;i++) s[i]=nondet_char(); s[5]=0; size_t n=copy_name(d,sizeof d,s); LEANC_REACH("c"); assert(n<=3&&d[n]==0); for(size_t i=0;i<n;i++) assert(d[i]==s[i]); return 0; }
