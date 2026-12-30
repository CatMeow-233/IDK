#include "w.h"
int main(void) { struct contact c = {0}; if (!parse_contact(&c, "bob 42", 6)) return 1; return oldest(&c) != 42; }
