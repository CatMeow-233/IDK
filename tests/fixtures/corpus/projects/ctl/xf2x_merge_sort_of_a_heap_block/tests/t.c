#include "numbers.h"

int main(void)
{
    unsigned numbers[2] = {7, 3};
    return !(numbers_sort(numbers, 2) && numbers[0] == 3 && numbers[1] == 7);
}
