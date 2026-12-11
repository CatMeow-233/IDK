#include "flog.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') return pthread_mutex_cleanup(1u) != 0;
    if (argv[1][0] == 'b') return pthread_mutex_cleanup(8u) != 3;
    return 2;
}
