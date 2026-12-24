#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_items(7.0f, 2.0f) != 3;
    if (argv[1][0] == 'b') {
        int items[W_SHELVES] = {0};
        const float room[W_SHELVES] = {[15] = 8.0f};
        w_rack_j(items, room, 1.5f);
        return items[15] != 5;
    }
    return 2;
}
