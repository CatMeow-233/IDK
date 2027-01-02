#include "defect.h"
int minutes(int hours, int rest);
int main(void)
{
    int hours = ANY(7) & 15;
    int total = minutes(hours, 5);
    CHECK(total == 60 * hours + 5);
    return 0;
}
