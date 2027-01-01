#include "table.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return table_marked(2) != 7;
    if (argv[1][0] == 'b') return table_marked(1) != 7;
    return 2;
}
