#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_is_small(2.0) != 0;
    if (argv[1][0] == 'b')
        return w_is_small(0.5) != 1;
    return 2;
}
