#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_low(1) != 33;
    if (argv[1][0] == 'b') return w_low(0x80000005u) != 37;
    return 2;
}
