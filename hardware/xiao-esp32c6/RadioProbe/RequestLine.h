#pragma once
#include <stddef.h>

class RequestLine {
 public:
  enum Result { Pending, Ready, Invalid };

  Result push(int ch) {
    if (ch < 0) return Pending;
    if (ch == '\n') {
      bytes[used] = 0;
      Result result = overflow || used == 0 ? Invalid : Ready;
      used = 0;
      overflow = false;
      return result;
    }
    if (ch == 0 || used == sizeof(bytes) - 1) overflow = true;
    else bytes[used++] = static_cast<char>(ch);
    return Pending;
  }

  char *data() { return bytes; }

 private:
  char bytes[256]{};
  size_t used = 0;
  bool overflow = false;
};
