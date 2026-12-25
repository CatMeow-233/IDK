#include "marks.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return last_mark_changes(4, 0) != 0;
    if (argv[1][0] == 'b') return last_mark_changes(1, 3851174991u) != 0;
    return 2;
}
