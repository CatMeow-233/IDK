#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_pack(2) != 2;
    if (argv[1][0] == 'b')
        return w_pack(3) != 3;
    return 2;
}
