#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_below(1) != 0xffffffffu;
    if (argv[1][0] == 'b')
        return w_below(0x80000005u) != 0x7ffffffbu;
    return 2;
}
