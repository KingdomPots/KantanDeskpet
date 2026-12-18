import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget
from chat_bubble import ChatBubble

app = QApplication.instance() or QApplication([])


def test_pages_and_speech_callback():
    pet = QWidget(); pet.show()
    bubble = ChatBubble(pet)
    heard = []
    bubble.show_text("First sentence. " + "word " * 60, speak=heard.append)
    assert bubble.isVisible()
    assert len(bubble.pages) > 1
    assert heard == [bubble.pages[0]]
    bubble.speech_finished()
    assert heard[-1] == bubble.pages[1]
    bubble.clear()
    assert not bubble.isVisible()
    pet.close()


def test_thinking_and_position_clamps():
    pet = QWidget(); pet.resize(80, 60); pet.move(-100, -100); pet.show()
    bubble = ChatBubble(pet)
    bubble.thinking()
    app.processEvents()
    bounds = pet.screen().availableGeometry()
    assert bubble.isVisible()
    assert bounds.left() <= bubble.x() <= bounds.right()
    assert bounds.top() <= bubble.y() <= bounds.bottom()
    pet.hide(); bubble.show_text("hidden pet")
    assert not bubble.isVisible()
    pet.close()
