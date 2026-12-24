#include "vec.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return vec_last(2, sizeof(long)) != 7;
    if (argv[1][0] == 'b') return vec_last(2, 4) != -1;
    return 2;
}
