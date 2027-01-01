#include "tables.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return table_last((const int[]){1, 2}, 2) != 3;
    if (argv[1][0] == 'b') return table_last((const int[]){9}, 1) != 10;
    return 2;
}
