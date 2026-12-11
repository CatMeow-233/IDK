#include "flog.h"
int flog2(unsigned x){ int r=0; while(x>1u && r<5){x>>=1;r++;} return r; }
int getcount(const char *s){ int n=0; while(s[n]!='\0' && n<4) n++; return n; }
