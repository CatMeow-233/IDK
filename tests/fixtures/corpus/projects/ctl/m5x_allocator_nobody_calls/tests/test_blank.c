#include "blank.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        int v[3] = {1, 5, 9};
        blank_front(v, 3);
        return v[0] != 0 || v[1] != 0 || v[2] != 9;
    }
    if (argv[1][0] == 'b') {
        int v[1] = {7};
        blank_front(v, 1);
        return v[0] != 7;
    }
    return 2;
}
