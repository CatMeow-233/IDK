#ifndef W_H
#define W_H
enum a_right { A_NONE, A_READ = 1, A_WRITE = 2, A_EXEC = 4 };
struct a_entry { enum a_right rights : 4; unsigned used : 4; };
enum a_right a_read_only(enum a_right rights);
#endif
