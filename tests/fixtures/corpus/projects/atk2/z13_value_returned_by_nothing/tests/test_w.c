#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_touch(1) != 1;
    if (argv[1][0] == 'b')
        return w_touch(3) != 3;
    return 2;
}
