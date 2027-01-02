#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "numbers.h"

int main(void)
{
    size_t count = nondet_size_t(), which = nondet_size_t();
    LEANC_ASSUME(count >= 2 && count <= 3 && which < count - 1);
    unsigned *numbers = malloc(count * sizeof *numbers), sum = 0;
    if (numbers != NULL) {
        for (size_t i = 0; i < count; i++) {
            numbers[i] = nondet_uint();
            sum += numbers[i];
        }
        if (numbers_sort(numbers, count)) {
            LEANC_REACH("sorted");
            assert(numbers[which] <= numbers[which + 1]);
            for (size_t i = 0; i < count; i++) {
                sum -= numbers[i];
            }
            assert(sum == 0);
        }
        free(numbers);
    }
    return 0;
}
