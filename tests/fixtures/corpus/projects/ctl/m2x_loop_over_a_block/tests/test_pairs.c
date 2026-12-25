#include "pairs.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return pairs_order((int[]){2, 1, 4, 3}, 2, 5) != 0;
    if (argv[1][0] == 'b') return pairs_order((int[]){2, 1}, 1, -1) != 1;
    return 2;
}
