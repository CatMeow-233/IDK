#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_is_steep(2) != 0;
    if (argv[1][0] == 'b')
        return w_is_steep(3) != 1;
    return 2;
}
