#include <string.h>
#include "both.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return both((const int[]){1, 6}, 2) != 52;
    }
    return 2;
}
