#include "tally.h"
int main(int argc, char **argv)
{
    const int a[4] = {1, 2, 3, 4};
    if (argc != 2 || argv[1][0] != 'a') return 2;
    return tally_below(a, 3, 9) == 123456;
}
