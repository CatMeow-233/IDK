#include "flog.h"
__attribute__((weak)) int xdr_int(void *xdrs, int *ip) { (void)xdrs; (void)ip; return 0; }
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return flog2(1u) != 0;
    if (argv[1][0] == 'b') return flog2(8u) != 3;
    return 2;
}
