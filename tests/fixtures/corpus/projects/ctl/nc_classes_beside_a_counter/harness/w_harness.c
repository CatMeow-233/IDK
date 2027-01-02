#include <assert.h>
#include <string.h>
#include "leanc.h"
#include "w.h"
int main(void)
{
    char text[5];
    for (int i = 0; i < 4; i++) text[i] = nondet_char();
    text[4] = 0;
    struct w_line line = {.unit = "12"};
    size_t length = strlen(text);
    assert(w_read(&line, text, length) == length && line.digits >= 0 && line.digits <= 4);
    w_marks(&line, text);
    assert(line.used == length && !(length > 0 && line.marks[0] >= 'a' && line.marks[0] <= 'z'));
    w_values(&line, "3 4");
    LEANC_REACH("read");
    assert(line.count == 2 && line.values[0] == 3 && line.values[1] == 4);
    assert(w_unit(&line, 1) == 12 + 2 && w_unit(&line, 0) == 7 + 2);
    return 0;
}
