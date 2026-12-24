#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_is_set(0) != 0;
    if (argv[1][0] == 'b')
        return w_is_set(1) != 1;
    return 2;
}
