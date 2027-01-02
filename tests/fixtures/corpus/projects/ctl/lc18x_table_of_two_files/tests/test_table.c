#include <string.h>
#include "table.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return marked((const int[]){1, 9, 4}, 3) != 2;
    }
    return 2;
}
