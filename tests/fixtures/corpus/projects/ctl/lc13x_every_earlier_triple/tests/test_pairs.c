#include <string.h>
#include "pairs.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return inversions((const int[]){4, 3, 2, 1}, 4) != 4;
    }
    return 2;
}
