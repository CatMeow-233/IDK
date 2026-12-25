#include "keep.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        int a[2] = {9, 2};
        return keeps(a, a) != 1;
    }
    if (argv[1][0] == 'b') {
        int a[2] = {9, 2};
        return keeps(a, a) != 1;
    }
    return 2;
}
