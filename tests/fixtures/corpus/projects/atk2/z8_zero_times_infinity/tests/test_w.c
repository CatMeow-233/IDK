#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_is_large(0.5, 3.0) != 1;
    if (argv[1][0] == 'b')
        return w_is_large(0.5, 1.0) != 0;
    return 2;
}
