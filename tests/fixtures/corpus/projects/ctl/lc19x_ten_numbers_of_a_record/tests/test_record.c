#include <string.h>
#include "record.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return days_of((const int[]){1, 2, 3}, 3) != 0;
    }
    return 2;
}
