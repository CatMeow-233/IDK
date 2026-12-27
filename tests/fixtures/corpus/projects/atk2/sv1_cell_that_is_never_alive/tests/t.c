#include "m.h"

int main(void)
{
    struct cell row[3] = {{1, 5}, {0, 7}};
    return age_of(row, 0) != 6 || age_of(row, 1) != 7 || row[0].alive != 1;
}
