#include <string.h>
#include "value.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return padded((const int[]){1, 9, 3}, 3) != 5;
    }
    return 2;
}
