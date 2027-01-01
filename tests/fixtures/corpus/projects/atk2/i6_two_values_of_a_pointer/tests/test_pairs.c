#include "pairs.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        const int a[4] = {5, 5, 7, 7};
        return pairs_differ(a, 2, 0) != 0;
    }
    if (argv[1][0] == 'b') {
        const int a[4] = {5, 5, 7, 8};
        return pairs_differ(a, 2, 4577) != 1;
    }
    return 2;
}
