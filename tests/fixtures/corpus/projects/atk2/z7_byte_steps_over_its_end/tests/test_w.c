#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_next(2) != 3;
    if (argv[1][0] == 'b')
        return w_next(3) != 4;
    return 2;
}
