#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_above(3) != 1;
    if (argv[1][0] == 'b') return w_above(1);
    return 2;
}
