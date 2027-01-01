#include "cursor.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        int cells[3] = {3, 1, 7};
        struct cursor c = {0, 0};
        write_twice(&c, cells, 2);
        return cells[0] != 0 || cells[1] != 0 || cells[2] != 7;
    }
    if (argv[1][0] == 'b') {
        int cells[3] = {3, 1, 7};
        struct cursor c = {0, 0};
        write_twice(&c, cells, 0);
        return cells[0] != 3 || cells[2] != 7;
    }
    return 2;
}
