#include "cursor.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        int first = 1, second = 7, scratch = 3;
        struct cursor c = {&scratch, 0};
        write_twice(&c, &first, &second, 2, 0);
        return second != 7 || scratch != 0;
    }
    if (argv[1][0] == 'b') {
        int first = 1, second = 7, scratch = 3;
        struct cursor c = {&scratch, 0};
        write_twice(&c, &first, &second, 0, 0);
        return second != 7 || scratch != 3;
    }
    return 2;
}
