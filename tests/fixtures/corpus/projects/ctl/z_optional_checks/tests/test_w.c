#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_pack(1, 5, 0.5) != 64;
    if (argv[1][0] == 'b')
        return w_pack(9, 5, 0.5) != 0;
    return 2;
}
