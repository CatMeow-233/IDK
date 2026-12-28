#include "m.h"

int main(void)
{
    const struct cell row[2] = {{1, 5}, {0, 7}};
    return age_of(row, 0) != 5 || age_of(row, 1) != 7;
}
