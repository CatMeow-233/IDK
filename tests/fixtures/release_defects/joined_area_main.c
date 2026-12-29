#include "defect.h"
int is_full(float area);
int main(void)
{
    int area = ANY(4087);
    int full = is_full((float)area);
    CHECK(full == (area == 4087));
    return 0;
}
