#include <assert.h>
#include <stdlib.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    size_t size = nondet_size_t();
    LEANC_ASSUME(size >= 1 && size <= 100000);
    char *text = malloc(size);
    LEANC_ASSUME(text != NULL);
    struct w_line line = {{0}, 0, {0}, 0, 0, 0, "12"};
    size_t read = w_read(&line, text, size);
    LEANC_REACH("read");
    assert(read == size && line.digits >= 0);
    free(text);
    return 0;
}
