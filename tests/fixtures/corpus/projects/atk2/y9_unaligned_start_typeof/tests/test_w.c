#include "w.h"
static _Alignas(4) const unsigned char bytes[8] = {1, 2, 3};
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_sum(bytes, 3) != 6;
    if (argv[1][0] == 'b') return w_sum(bytes, 0) != 0;
    return 2;
}
