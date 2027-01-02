#include <string.h>
#include "nodes.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return longest((const int[]){1, 9, 7}, 3) != 10;
    }
    return 2;
}
