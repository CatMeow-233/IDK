#include <string.h>
#include "dates.h"
int main(int argc, char **argv)
{
    if (argc != 2) return 2;
    if (argv[1][0] == 'a') {
        return day_of_year(3, 1) != 60 || day_of_year(12, 31) != 365;
    }
    return 2;
}
