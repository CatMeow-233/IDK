#include "m.h"

int grade(int points)
{
    if (points < 50)
        return 0;
    if (points < 70)
        return 1;
    if (points < 90)
        return 2;
    return 4;
}
