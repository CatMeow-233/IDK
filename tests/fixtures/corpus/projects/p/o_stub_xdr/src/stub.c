#include "flog.h"
int flog_stub_anchor(void);
#ifndef __OPTIMIZE__
int xdr_int(void *xdrs, int *ip) { (void)xdrs; (void)ip; return 0; }
#endif
