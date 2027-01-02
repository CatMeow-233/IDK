#include "m.h"

int main(void)
{
    require(days_of(SHORT_MONTH, 0) == 30, "june");
    require(days_of(LONG_MONTH, 1) == 31, "july");
    return 0;
}
