#include "tickets.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return tickets_drawn(2, 0) != 2;
    }
    if (argv[1][0] == 'b') {
        return tickets_drawn(0, 0) != 0;
    }
    return 2;
}
