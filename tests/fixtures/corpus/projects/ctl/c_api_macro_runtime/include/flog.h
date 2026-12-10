#ifndef FLOG_H
#define FLOG_H
int flog2(unsigned x);
int xdr_int(void *xdrs, int *ip);
#define FLOG_XDR() xdr_int((void *)0, (int *)0)
#endif
