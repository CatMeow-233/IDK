#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_run(1, 5) != 5;
    if (argv[1][0] == 'b')
        return w_run(0, 256) != 0;
    return 2;
}
