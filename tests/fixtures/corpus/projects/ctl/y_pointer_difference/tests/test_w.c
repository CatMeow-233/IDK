#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return w_sum((const unsigned char[8]){1, 2, 3}, 3) != 6;
    if (argv[1][0] == 'b') return w_sum((const unsigned char[8]){1, 2, 3}, 0) != 0;
    return 2;
}
