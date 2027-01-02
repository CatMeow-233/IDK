#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_compare(1, 0, 7) != W_NOT_LOWER;
    if (argv[1][0] == 'b') return w_compare(0, 2, 7) != W_LOWER;
    return 2;
}
