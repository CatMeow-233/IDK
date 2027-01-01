#include "w.h"
int main(int argc, char **argv)
{
    if (argc != 2)
        return 2;
    if (argv[1][0] == 'a')
        return w_put(&(struct w_box){{0}, 7}, 1, 5) != 1;
    if (argv[1][0] == 'b')
        return w_put(&(struct w_box){{0}, 7}, 9, 5) != 0;
    return 2;
}
